"""Tests for Confluence plugin detection, macro builders, and SVG normalization."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sphinx.application import Sphinx

from doxtr_theme_core import (
    build_d2_confluence_macro,
    build_drawio_confluence_macro,
    build_plantuml_confluence_macro,
    detect_confluence_capabilities,
    prepare_standalone_svg,
    write_confluence_svg_asset,
)


class _MockRest:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.url = None
        self.session = None

    def get(self, path, params=None):
        self.calls.append((path, params))
        val = self.responses.get(path)
        if isinstance(val, Exception):
            raise val
        if callable(val):
            return val(params)
        return val


def _make_mock_app(**cfg_overrides):
    cfg = SimpleNamespace(
        confluence_cloud=False,
        confluence_editor="",
        doxtr_confluence_plugins={},
        doxtr_confluence_detect_plugins=True,
        doxtr_confluence_svg="auto",
    )
    for k, v in cfg_overrides.items():
        setattr(cfg, k, v)
    return SimpleNamespace(
        config=cfg,
        builder=SimpleNamespace(
            supported_image_types=["image/png", "image/svg+xml"],
            publisher=SimpleNamespace(rest=None),
        ),
    )


def test_detect_upm_plugins_and_overrides() -> None:
    rest = _MockRest(
        {
            "rest/plugins/1.0/": {
                "plugins": [
                    {
                        "key": "de.griffel.confluence.plugins.plant-uml",
                        "name": "Confluence PlantUML Plugin",
                        "enabled": True,
                    },
                    {
                        "key": "com.mxgraph.confluence.plugins.diagramly",
                        "name": "draw.io Diagrams for Confluence",
                        "enabled": True,
                    },
                    {
                        "key": "com.example.disabled.d2lang",
                        "name": "D2 Diagrams",
                        "enabled": False,
                    },
                ]
            }
        }
    )
    app = _make_mock_app()
    app.builder.publisher.rest = rest

    caps = detect_confluence_capabilities(app)
    assert caps.probed is True
    assert caps.plantuml_macro == "plantuml"
    assert caps.drawio_macro == "drawio"
    assert caps.d2_macro is None
    assert caps.supports_svg is True

    # Cached on second call without hitting REST again
    caps_cached = detect_confluence_capabilities(app)
    assert caps_cached is caps
    assert len(rest.calls) == 1

    # Explicit overrides win (custom macro name and suppression)
    app2 = _make_mock_app(
        doxtr_confluence_plugins={"plantuml": "plantumlrender", "drawio": False},
        confluence_cloud=True,
    )
    app2.builder.publisher.rest = rest
    caps2 = detect_confluence_capabilities(app2)
    assert caps2.plantuml_macro == "plantumlrender"
    assert caps2.drawio_macro is None
    assert caps2.editor_version == "v2"
    assert caps2.supports_svg is False


def test_detect_cql_fallback_when_upm_denied() -> None:
    def _cql(params):
        cql = (params or {}).get("cql", "")
        if "macro='plantumlcloud'" in cql or "macro='drawio'" in cql:
            return {"totalSize": 1, "results": [{"id": "123"}]}
        return {"totalSize": 0, "results": []}

    rest = _MockRest(
        {
            "rest/plugins/1.0/": RuntimeError("403 Forbidden"),
            "rest/api/search": _cql,
        }
    )
    app = _make_mock_app(confluence_cloud=True, doxtr_confluence_svg=True)
    app.builder.publisher.rest = rest

    caps = detect_confluence_capabilities(app)
    assert caps.plantuml_macro == "plantumlcloud"
    assert caps.drawio_macro == "drawio"
    assert caps.supports_svg is True


def test_macro_builders_and_standalone_svg(tmp_path: Path) -> None:
    puml_xml = build_plantuml_confluence_macro("@startuml\nA -> B : ]]>\n@enduml")
    assert 'ac:name="plantuml"' in puml_xml
    assert '<ac:parameter ac:name="format">SVG</ac:parameter>' in puml_xml
    assert "]]]]><![CDATA[>" in puml_xml

    drawio_xml = build_drawio_confluence_macro(
        "arch.drawio",
        display_name="Architecture & Flow",
        page_index=1,
    )
    assert 'ac:name="drawio"' in drawio_xml
    assert '<ac:parameter ac:name="diagramName">arch.drawio</ac:parameter>' in drawio_xml
    assert "Architecture &amp; Flow" in drawio_xml
    assert '<ac:parameter ac:name="pageIndex">1</ac:parameter>' in drawio_xml

    d2_xml = build_d2_confluence_macro("x -> y")
    assert 'ac:name="d2"' in d2_xml
    assert "x -> y" in d2_xml

    raw_svg = '<svg viewBox="0 0 640 320" width="100%"><rect fill="var(--dd-surface, #F8FAFC)" width="10" height="10"/></svg>'
    normalized = prepare_standalone_svg(raw_svg, background="#FFFFFF")
    assert normalized.startswith('<?xml version="1.0" encoding="UTF-8" standalone="no"?>')
    assert 'width="640"' in normalized
    assert 'height="320"' in normalized
    assert 'xmlns="http://www.w3.org/2000/svg"' in normalized
    assert "#F8FAFC" in normalized
    assert "var(--dd-surface" not in normalized
    assert '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF" />' in normalized

    uri = write_confluence_svg_asset(tmp_path, "_svg_out", raw_svg, stem_prefix="test")
    assert uri.startswith("_svg_out/test-") and uri.endswith(".svg")
    assert (tmp_path / uri).is_file()


def test_sphinx_confluence_uml_node_transforms_to_macro_and_safe_png(
    tmp_path: Path, monkeypatch
) -> None:
    pytest_mod = __import__("pytest")
    pytest_mod.importorskip("sphinxcontrib.confluencebuilder")
    puml_mod = pytest_mod.importorskip("sphinxcontrib.plantuml")

    src = tmp_path / "src"
    out = tmp_path / "out"
    dt = tmp_path / "dt"
    src.mkdir()
    (src / "conf.py").write_text(
        "\n".join(
            [
                "extensions = ['sphinxcontrib.confluencebuilder', 'sphinxcontrib.plantuml', 'doxtr_theme_core']",
                "confluence_page_generation_notice = False",
                "confluence_adv_restricted = ['ext-sphinxcontrib.mermaid']",
                "doxtr_confluence_plugins = {'plantuml': 'plantuml'}",
            ]
        ),
        encoding="utf-8",
    )
    (src / "index.rst").write_text(
        "Demo\n====\n\n.. uml::\n\n   Alice -> Bob: Hi\n",
        encoding="utf-8",
    )

    app = Sphinx(
        srcdir=str(src),
        confdir=str(src),
        outdir=str(out),
        doctreedir=str(dt),
        buildername="confluence",
    )
    app.build()
    conf_xml = (out / "index.conf").read_text(encoding="utf-8")
    assert 'ac:name="plantuml"' in conf_xml
    assert "Alice -&gt; Bob: Hi" in conf_xml or "Alice -> Bob: Hi" in conf_xml

    # Without plugin, even HTML-only plantuml_output_format='svg_obj' renders cleanly instead of crashing
    src2 = tmp_path / "src2"
    out2 = tmp_path / "out2"
    dt2 = tmp_path / "dt2"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "\n".join(
            [
                "extensions = ['sphinxcontrib.confluencebuilder', 'sphinxcontrib.plantuml', 'doxtr_theme_core']",
                "confluence_page_generation_notice = False",
                "confluence_adv_restricted = ['ext-sphinxcontrib.mermaid']",
                "plantuml_output_format = 'svg_obj'",
                "doxtr_confluence_svg = False",
            ]
        ),
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text(
        "Demo\n====\n\n.. uml::\n\n   Alice -> Bob: Safe PNG\n",
        encoding="utf-8",
    )

    fake_png = out2 / "plantuml-fake.png"

    def _fake_render(proxy, node, fmt):
        out2.mkdir(parents=True, exist_ok=True)
        fake_png.write_bytes(b"\x89PNG\r\n\x1a\n")
        return f"plantuml-fake.{fmt}", str(out2 / f"plantuml-fake.{fmt}")

    monkeypatch.setattr(puml_mod, "render_plantuml", _fake_render)
    app2 = Sphinx(
        srcdir=str(src2),
        confdir=str(src2),
        outdir=str(out2),
        doctreedir=str(dt2),
        buildername="confluence",
    )
    app2.build()
    conf2_xml = (out2 / "index.conf").read_text(encoding="utf-8")
    assert "plantuml-fake.png" in conf2_xml
