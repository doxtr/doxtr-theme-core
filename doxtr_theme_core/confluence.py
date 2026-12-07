"""Confluence plugin capability detection, source macro builders, and SVG helpers.

This module provides shared Confluence integration primitives used by Doxtr
extensions (``doxtr-roadmap``, ``doxtr-drawio``, ``doxtr-secops``, ``doxtr-doto``,
``doxtr-d2``, etc.) during ``confluence`` and ``singleconfluence`` builds:

1. **Plugin & capability detection** (:func:`detect_confluence_capabilities`):
   Honors explicit ``conf.py`` configuration (``doxtr_confluence_plugins``,
   ``doxtr_confluence_svg``, ``doxtr_confluence_detect_plugins``) and, when
   publishing against a live Confluence instance, probes UPM
   (``/rest/plugins/1.0/``) with a CQL macro-usage fallback
   (``/rest/api/search?cql=macro='...'``) to determine whether PlantUML,
   draw.io, D2, or Mermaid plugins are available on the target instance.
2. **Native Storage XHTML macro builders**:
   Generates clean ``<ac:structured-macro>`` fragments for PlantUML source,
   draw.io diagram attachments, and D2 source so Confluence renders live,
   editable diagrams natively whenever the corresponding app is installed.
3. **Standalone SVG preparation**:
   Normalizes inline SVG markup (XML declaration, concrete color fallbacks
   instead of ``var(--...)``, explicit numeric pixel ``width``/``height`` from
   ``viewBox``, optional background fill) so uploaded SVG attachments render
   reliably under ``sphinxcontrib-confluencebuilder``.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from docutils import nodes
from sphinx.util import logging

logger = logging.getLogger(__name__)

CONFLUENCE_BUILDERS = ("confluence", "singleconfluence")

_DEFAULT_MACRO_NAMES: dict[str, str] = {
    "plantuml": "plantuml",
    "drawio": "drawio",
    "d2": "d2",
    "mermaid": "mermaid",
}

_PLUGIN_MATCHERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("plantuml", ("plant-uml", "plantuml")),
    ("drawio", ("com.mxgraph.confluence.plugins.diagramly", "diagramly", "drawio", "diagrams.net")),
    ("d2", ("d2lang", "d2-diagram", "d2 diagrams")),
    ("mermaid", ("mermaid",)),
)

_CQL_PROBE_MACROS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("plantuml", ("plantuml", "plantumlcloud", "plantumlrender")),
    ("drawio", ("drawio",)),
    ("d2", ("d2",)),
    ("mermaid", ("mermaid",)),
)

_CSS_VAR_RE = re.compile(r"var\(\s*--[A-Za-z0-9_-]+\s*,\s*([^)]+?)\s*\)")
_XML_DECL_RE = re.compile(r"^\s*<\?xml\b", re.IGNORECASE)
_SVG_OPEN_TAG_RE = re.compile(r"<svg\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_ATTR_WIDTH_RE = re.compile(r'\bwidth\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_ATTR_HEIGHT_RE = re.compile(r'\bheight\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_ATTR_VIEWBOX_RE = re.compile(r'\bviewBox\s*=\s*(["\'])(.*?)\1', re.IGNORECASE)
_ATTR_XMLNS_RE = re.compile(r'\bxmlns\s*=', re.IGNORECASE)
_NUMERIC_DIM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)(?:px)?\s*$", re.IGNORECASE)


@dataclass
class ConfluenceCapabilities:
    """Resolved Confluence plugin and media capabilities for the current build."""

    plugins: dict[str, str] = field(default_factory=dict)
    supports_svg: bool = True
    is_cloud: bool = False
    editor_version: str = ""
    probed: bool = False

    @property
    def plantuml_macro(self) -> str | None:
        return self.plugins.get("plantuml")

    @property
    def drawio_macro(self) -> str | None:
        return self.plugins.get("drawio")

    @property
    def d2_macro(self) -> str | None:
        return self.plugins.get("d2")

    @property
    def mermaid_macro(self) -> str | None:
        return self.plugins.get("mermaid")

    def has_plugin(self, name: str) -> bool:
        """Return True if *name* (e.g. ``'plantuml'`` or ``'drawio'``) is enabled."""
        return name.lower() in self.plugins

    def macro_for(self, name: str) -> str | None:
        """Return the Confluence macro name configured/detected for *name*."""
        return self.plugins.get(name.lower())


def _resolve_app(app_or_env: Any) -> Any:
    if hasattr(app_or_env, "builder") and hasattr(app_or_env, "config"):
        return app_or_env
    app = getattr(app_or_env, "app", None) or getattr(app_or_env, "_app", None)
    return app or app_or_env


def _resolve_supports_svg(app: Any, editor_version: str) -> bool:
    config = getattr(app, "config", None)
    builder = getattr(app, "builder", None)
    supported_types = getattr(builder, "supported_image_types", None) or ()
    builder_allows_svg = not supported_types or "image/svg+xml" in supported_types

    raw = getattr(config, "doxtr_confluence_svg", "auto")
    if isinstance(raw, bool):
        return raw and builder_allows_svg
    if isinstance(raw, str):
        norm = raw.strip().lower()
        if norm in {"true", "1", "yes", "on", "svg"}:
            return builder_allows_svg
        if norm in {"false", "0", "no", "off", "png", "none"}:
            return False

    # Auto mode: Confluence Data Center/Server (v1 editor) displays attached
    # SVGs cleanly; Cloud v2 editor rasterizes/degrades SVGs unless opted in.
    if editor_version == "v2":
        return False
    return builder_allows_svg


def _infer_plantuml_macro_from_plugin(key: str, name: str) -> str:
    combined = f"{key} {name}".lower()
    if "cloud" in combined:
        return "plantumlcloud"
    if "plantumlrender" in combined or ("render" in combined and "avono" in combined):
        return "plantumlrender"
    return "plantuml"


def _rest_json_get(
    rest: Any,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    accept: str | None = None,
) -> tuple[dict[str, Any] | None, bool]:
    """Perform a non-retrying GET if a requests Session exists, else use ``rest.get``."""
    session = getattr(rest, "session", None)
    base_url = getattr(rest, "url", None)
    if session is not None and callable(getattr(session, "get", None)) and base_url:
        headers = {"Accept": accept} if accept else None
        try:
            url = f"{str(base_url).rstrip('/')}/{path.lstrip('/')}"
            resp = session.get(url, params=params, headers=headers, timeout=5)
            if getattr(resp, "status_code", 0) != 200:
                return None, False
            data = resp.json()
            return (data, True) if isinstance(data, dict) else (None, False)
        except Exception:
            return None, False

    get_fn = getattr(rest, "get", None)
    if callable(get_fn):
        try:
            data = get_fn(path, params) if params is not None else get_fn(path)
            if hasattr(data, "json") and callable(data.json):
                if getattr(data, "status_code", 200) != 200:
                    return None, False
                data = data.json()
            return (data, True) if isinstance(data, dict) else (None, False)
        except Exception:
            return None, False

    return None, False


def _probe_upm_plugins(rest: Any) -> tuple[dict[str, str], bool]:
    """Query ``/rest/plugins/1.0/`` (UPM) on Confluence Server/Data Center."""
    detected: dict[str, str] = {}
    resp, ok = _rest_json_get(
        rest,
        "rest/plugins/1.0/",
        params={"os_authType": "basic"},
        accept="application/vnd.atl.plugins+json, application/json",
    )
    if not ok or not isinstance(resp, dict):
        return detected, False

    plugins_list = resp.get("plugins")
    if not isinstance(plugins_list, list):
        return detected, False

    for entry in plugins_list:
        if not isinstance(entry, dict):
            continue
        if entry.get("enabled", True) is False:
            continue
        key = str(entry.get("key") or "")
        name = str(entry.get("name") or "")
        haystack = f"{key} {name}".lower()
        for canonical, needles in _PLUGIN_MATCHERS:
            if canonical in detected:
                continue
            if any(needle in haystack for needle in needles):
                if canonical == "plantuml":
                    detected[canonical] = _infer_plantuml_macro_from_plugin(key, name)
                else:
                    detected[canonical] = _DEFAULT_MACRO_NAMES[canonical]

    return detected, True


def _probe_cql_macros(rest: Any, skip_keys: set[str]) -> tuple[dict[str, str], bool]:
    """Fallback probe checking Confluence CQL search for known macro usage."""
    detected: dict[str, str] = {}
    any_ok = False
    for canonical, candidates in _CQL_PROBE_MACROS:
        if canonical in skip_keys:
            continue
        for macro_name in candidates:
            cql = f"macro='{macro_name}'"
            resp, ok = _rest_json_get(rest, "rest/api/search", params={"cql": cql, "limit": 1})
            if not ok or not isinstance(resp, dict):
                continue
            any_ok = True
            total = int(resp.get("totalSize", 0) or 0)
            results = resp.get("results") or []
            if total > 0 or len(results) > 0:
                detected[canonical] = macro_name
                break

    return detected, any_ok


def detect_confluence_capabilities(app_or_env: Any) -> ConfluenceCapabilities:
    """Detect Confluence plugin macros and SVG support once per Sphinx build.

    Explicit overrides via ``doxtr_confluence_plugins`` always take priority over
    live REST probing. Live probing is only attempted when
    ``doxtr_confluence_detect_plugins`` is ``True`` and the active Confluence
    builder holds an authenticated REST client (``builder.publisher.rest``).
    All REST errors are swallowed safely so builds never fail due to restricted
    UPM permissions.
    """
    app = _resolve_app(app_or_env)
    cached = getattr(app, "_doxtr_confluence_capabilities", None)
    if isinstance(cached, ConfluenceCapabilities):
        return cached

    config = getattr(app, "config", None)
    builder = getattr(app, "builder", None)

    is_cloud = bool(getattr(config, "confluence_cloud", False))
    editor_version = str(getattr(config, "confluence_editor", "") or "").lower()
    if not editor_version and is_cloud:
        editor_version = "v2"

    supports_svg = _resolve_supports_svg(app, editor_version)

    raw_overrides = getattr(config, "doxtr_confluence_plugins", None)
    overrides: dict[str, Any] = dict(raw_overrides) if isinstance(raw_overrides, dict) else {}
    suppressed: set[str] = set()
    plugins: dict[str, str] = {}

    for raw_k, raw_v in overrides.items():
        key = str(raw_k).strip().lower()
        if raw_v is False or raw_v is None:
            suppressed.add(key)
        elif raw_v is True:
            plugins[key] = _DEFAULT_MACRO_NAMES.get(key, key)
        elif isinstance(raw_v, str) and raw_v.strip():
            plugins[key] = raw_v.strip()

    probed = False
    detect_enabled = bool(getattr(config, "doxtr_confluence_detect_plugins", True))
    publisher = getattr(builder, "publisher", None)
    rest = getattr(publisher, "rest", None)

    if detect_enabled and rest is not None:
        probed = True
        upm_found, upm_ok = _probe_upm_plugins(rest)
        for key, macro_name in upm_found.items():
            if key not in suppressed and key not in plugins:
                plugins[key] = macro_name
        if not upm_ok:
            # UPM may be restricted for non-admins or Confluence Cloud; try CQL macro lookup.
            cql_found, cql_ok = _probe_cql_macros(rest, suppressed | set(plugins))
            for key, macro_name in cql_found.items():
                if key not in suppressed and key not in plugins:
                    plugins[key] = macro_name
            if not cql_ok:
                logger.info(
                    "[Doxtr Confluence] Plugin auto-detection unavailable (insufficient REST "
                    "permissions or offline); configure `doxtr_confluence_plugins` in conf.py "
                    "to enable native PlantUML/draw.io source macros."
                )

    if plugins:
        logger.info("[Doxtr Confluence] Active source macros: %s", plugins)

    caps = ConfluenceCapabilities(
        plugins=plugins,
        supports_svg=supports_svg,
        is_cloud=is_cloud,
        editor_version=editor_version,
        probed=probed,
    )
    try:
        app._doxtr_confluence_capabilities = caps
    except Exception:
        pass
    return caps


def escape_cdata(text: str) -> str:
    """Safely escape ``]]>`` inside XML ``<![CDATA[ ... ]]>`` sections."""
    return str(text).replace("]]>", "]]]]><![CDATA[>")


def build_plantuml_confluence_macro(
    puml_source: str,
    *,
    macro_name: str = "plantuml",
    output_format: str = "SVG",
    title: str | None = None,
) -> str:
    """Build a Confluence storage-format macro embedding raw PlantUML source."""
    safe_name = xml_escape(macro_name or "plantuml", {'"': "&quot;"})
    params: list[str] = []
    if safe_name in {"plantuml", "plantuml-macro"} and output_format:
        params.append(
            f'<ac:parameter ac:name="format">{xml_escape(output_format)}</ac:parameter>'
        )
    if title:
        params.append(f'<ac:parameter ac:name="title">{xml_escape(title)}</ac:parameter>')

    body = escape_cdata(puml_source.strip("\r\n"))
    return (
        f'<ac:structured-macro ac:name="{safe_name}" ac:schema-version="1">'
        f"{''.join(params)}"
        f"<ac:plain-text-body><![CDATA[{body}]]></ac:plain-text-body>"
        f"</ac:structured-macro>"
    )


def build_drawio_confluence_macro(
    diagram_name: str,
    *,
    display_name: str | None = None,
    macro_name: str = "drawio",
    page_index: int | None = None,
    page_name: str | None = None,
    zoom: str | None = None,
    lightbox: bool = True,
) -> str:
    """Build a Confluence storage-format draw.io macro referencing an attached ``.drawio``."""
    safe_macro = xml_escape(macro_name or "drawio", {'"': "&quot;"})
    disp = display_name or diagram_name
    params = [
        f'<ac:parameter ac:name="diagramName">{xml_escape(diagram_name)}</ac:parameter>',
        f'<ac:parameter ac:name="diagramDisplayName">{xml_escape(disp)}</ac:parameter>',
        '<ac:parameter ac:name="simple">0</ac:parameter>',
        f'<ac:parameter ac:name="lbox">{"1" if lightbox else "0"}</ac:parameter>',
    ]
    if zoom:
        params.append(f'<ac:parameter ac:name="zoom">{xml_escape(str(zoom))}</ac:parameter>')
    if page_name:
        params.append(f'<ac:parameter ac:name="pageName">{xml_escape(page_name)}</ac:parameter>')
    elif page_index is not None:
        params.append(f'<ac:parameter ac:name="pageIndex">{int(page_index)}</ac:parameter>')

    return (
        f'<ac:structured-macro ac:name="{safe_macro}" ac:schema-version="1">'
        f"{''.join(params)}"
        "</ac:structured-macro>"
    )


def build_d2_confluence_macro(
    d2_source: str,
    *,
    macro_name: str = "d2",
) -> str:
    """Build a Confluence storage-format macro embedding raw D2 source."""
    safe_macro = xml_escape(macro_name or "d2", {'"': "&quot;"})
    body = escape_cdata(d2_source.strip("\r\n"))
    return (
        f'<ac:structured-macro ac:name="{safe_macro}" ac:schema-version="1">'
        f"<ac:plain-text-body><![CDATA[{body}]]></ac:plain-text-body>"
        "</ac:structured-macro>"
    )


def _format_px(value: int | float) -> str:
    fval = float(value)
    if fval.is_integer():
        return str(int(fval))
    return f"{fval:.2f}".rstrip("0").rstrip(".")


def prepare_standalone_svg(
    svg_markup: str,
    *,
    width: int | float | None = None,
    height: int | float | None = None,
    background: str | None = None,
) -> str:
    """Normalize SVG markup into a self-contained Confluence-friendly SVG file.

    - Resolves CSS ``var(--token, #fallback)`` expressions to concrete fallbacks.
    - Prepends ``<?xml version="1.0" encoding="UTF-8" standalone="no"?>`` if absent.
    - Ensures ``xmlns="http://www.w3.org/2000/svg"`` and numeric pixel ``width`` /
      ``height`` attributes (derived from ``viewBox`` when responsive percentages
      such as ``width="100%"`` are used).
    - Optionally inserts a full-canvas background ``<rect>``.
    """
    resolved = _CSS_VAR_RE.sub(r"\1", str(svg_markup).strip())

    def _rewrite_open_tag(match: re.Match[str]) -> str:
        attrs = match.group(1)

        vb_w: float | None = None
        vb_h: float | None = None
        vb_m = _ATTR_VIEWBOX_RE.search(attrs)
        if vb_m:
            parts = vb_m.group(2).replace(",", " ").split()
            if len(parts) == 4:
                try:
                    vb_w = float(parts[2])
                    vb_h = float(parts[3])
                except ValueError:
                    pass

        w_val: int | float | None = width
        w_m = _ATTR_WIDTH_RE.search(attrs)
        if w_val is None and w_m:
            nm = _NUMERIC_DIM_RE.match(w_m.group(2))
            if nm:
                w_val = float(nm.group(1))
        if w_val is None:
            w_val = vb_w

        h_val: int | float | None = height
        h_m = _ATTR_HEIGHT_RE.search(attrs)
        if h_val is None and h_m:
            nm = _NUMERIC_DIM_RE.match(h_m.group(2))
            if nm:
                h_val = float(nm.group(1))
        if h_val is None:
            h_val = vb_h

        if w_val is not None:
            w_str = _format_px(w_val)
            if w_m:
                attrs = _ATTR_WIDTH_RE.sub(f'width="{w_str}"', attrs, count=1)
            else:
                attrs += f' width="{w_str}"'
        if h_val is not None:
            h_str = _format_px(h_val)
            if h_m:
                attrs = _ATTR_HEIGHT_RE.sub(f'height="{h_str}"', attrs, count=1)
            else:
                attrs += f' height="{h_str}"'

        if not _ATTR_XMLNS_RE.search(attrs):
            attrs += ' xmlns="http://www.w3.org/2000/svg"'

        open_tag = f"<svg{attrs}>"
        if background:
            open_tag += (
                f'<rect x="0" y="0" width="100%" height="100%" '
                f'fill="{xml_escape(background, {chr(34): "&quot;"})}" />'
            )
        return open_tag

    resolved = _SVG_OPEN_TAG_RE.sub(_rewrite_open_tag, resolved, count=1)
    if not _XML_DECL_RE.match(resolved):
        resolved = '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n' + resolved
    return resolved


def write_confluence_svg_asset(
    outdir: str | Path,
    subdir: str,
    svg_markup: str,
    *,
    stem_prefix: str = "diagram",
    width: int | float | None = None,
    height: int | float | None = None,
    background: str | None = None,
) -> str:
    """Write a standalone normalized SVG asset under *outdir* and return its POSIX URI."""
    content = prepare_standalone_svg(
        svg_markup,
        width=width,
        height=height,
        background=background,
    )
    digest = hashlib.sha1(content.encode("utf-8")).hexdigest()[:12]
    rel_dir = subdir.strip("/").replace("\\", "/")
    target_dir = Path(outdir) / rel_dir if rel_dir else Path(outdir)
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{stem_prefix}-{digest}.svg"
    (target_dir / filename).write_text(content, encoding="utf-8")
    return f"{rel_dir}/{filename}" if rel_dir else filename


def copy_image_attributes(src: nodes.Node, dst: nodes.image) -> None:
    """Copy common image layout attributes (alt, align, width, height, classes) to *dst*."""
    if src.get("alt"):
        dst["alt"] = src["alt"]
    if src.get("align"):
        dst["align"] = src["align"]
    if src.get("width"):
        dst["width"] = src["width"]
    if src.get("height"):
        dst["height"] = src["height"]
    if src.get("scale"):
        dst["scale"] = src["scale"]
    classes = src.get("classes")
    if classes:
        dst["classes"] = list(classes)


def _create_plantuml_image_node(
    builder: Any,
    puml_node: nodes.Node,
    fmt: str,
    *,
    subdir: str = "_plantuml_confluence",
) -> nodes.image | None:
    """Render a ``sphinxcontrib.plantuml.plantuml`` node to PNG or standalone SVG."""
    try:
        from sphinxcontrib.plantuml import PlantUmlError, render_plantuml
    except Exception:
        return None

    proxy = SimpleNamespace(builder=builder)
    try:
        refname, outfname = render_plantuml(proxy, puml_node, fmt)
    except PlantUmlError as exc:
        logger.warning("[Doxtr Confluence] Failed rendering PlantUML diagram: %s", exc)
        return None

    out_path = Path(outfname)
    if fmt == "svg" and out_path.is_file():
        raw_svg = out_path.read_text(encoding="utf-8", errors="ignore")
        rel_uri = write_confluence_svg_asset(
            getattr(builder, "outdir", out_path.parent),
            subdir,
            raw_svg,
            stem_prefix="plantuml",
        )
    else:
        rel_uri = str(refname).replace(os.sep, "/")

    img = nodes.image(uri=rel_uri)
    copy_image_attributes(puml_node, img)
    if not img.get("alt"):
        img["alt"] = puml_node.get("caption") or "PlantUML diagram"
    return img


def convert_plantuml_node_for_confluence(
    node: nodes.Node,
    app: Any,
    *,
    mode: str = "auto",
    macro_override: str | None = None,
    subdir: str = "_plantuml_confluence",
) -> bool:
    """Replace a ``plantuml`` node with a Confluence macro or SVG/PNG image.

    Returns ``True`` if the node was transformed, ``False`` if left for default
    ``sphinxcontrib.plantuml`` handling.
    """
    if node.get("_doxtr_confluence_handled"):
        return False

    caps = detect_confluence_capabilities(app)
    builder = getattr(app, "builder", None)
    norm_mode = (mode or "auto").strip().lower()

    if norm_mode in {"macro", "plantuml", "source"} or (
        norm_mode == "auto" and caps.plantuml_macro is not None
    ):
        macro_name = macro_override or caps.plantuml_macro or "plantuml"
        output_fmt = "SVG" if caps.supports_svg else "PNG"
        macro_xml = build_plantuml_confluence_macro(
            str(node.get("uml", "")),
            macro_name=macro_name,
            output_format=output_fmt,
            title=node.get("caption") or None,
        )
        raw_node = nodes.raw("", macro_xml, format="confluence_storage")
        raw_node["_doxtr_confluence_handled"] = True
        node.replace_self(raw_node)
        return True

    config_fmt = str(getattr(getattr(app, "config", None), "plantuml_output_format", "") or "")
    target_fmt: str | None = None
    if norm_mode == "svg":
        target_fmt = "svg"
    elif norm_mode == "png":
        target_fmt = "png"
    elif norm_mode == "auto":
        if config_fmt not in {"png", "svg"}:
            # Avoid PlantUmlError from sphinxcontrib.plantuml on HTML formats like svg_obj.
            target_fmt = "svg" if caps.supports_svg else "png"
        elif config_fmt == "png" and caps.supports_svg:
            target_fmt = "svg"

    if target_fmt is None or builder is None:
        return False

    img_node = _create_plantuml_image_node(builder, node, target_fmt, subdir=subdir)
    if img_node is None:
        return False

    img_node["_doxtr_confluence_handled"] = True
    node.replace_self(img_node)
    return True


try:
    from sphinx.transforms.post_transforms import SphinxPostTransform
except Exception:  # pragma: no cover - defensive fallback
    SphinxPostTransform = None  # type: ignore[misc, assignment]


if SphinxPostTransform is not None:

    class PlantUMLConfluencePostTransform(SphinxPostTransform):
        """Convert generic ``.. uml::`` nodes to PlantUML macros or safe SVG/PNG on Confluence."""

        default_priority = 420
        builders = CONFLUENCE_BUILDERS

        def run(self, **kwargs: Any) -> None:
            try:
                from sphinxcontrib.plantuml import plantuml as plantuml_node
            except Exception:
                return

            app_obj = getattr(self.env, "_app", None) or self.app
            for pnode in list(self.document.findall(plantuml_node)):
                if pnode.get("_doxtr_confluence_handled"):
                    continue
                convert_plantuml_node_for_confluence(pnode, app_obj)

else:

    class PlantUMLConfluencePostTransform:  # type: ignore[no-redef]
        """No-op fallback when SphinxPostTransform is unavailable."""

        builders = CONFLUENCE_BUILDERS
        default_priority = 420


__all__ = [
    "CONFLUENCE_BUILDERS",
    "ConfluenceCapabilities",
    "PlantUMLConfluencePostTransform",
    "build_d2_confluence_macro",
    "build_drawio_confluence_macro",
    "build_plantuml_confluence_macro",
    "convert_plantuml_node_for_confluence",
    "copy_image_attributes",
    "detect_confluence_capabilities",
    "escape_cdata",
    "prepare_standalone_svg",
    "write_confluence_svg_asset",
]
