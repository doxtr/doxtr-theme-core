"""Universal ``.. stylebox::`` directive and cross-builder transforms."""

from __future__ import annotations

from typing import Any

from docutils import nodes
from docutils.parsers.rst import Directive, directives
from sphinx.transforms.post_transforms import SphinxPostTransform


class StyleBoxDirective(Directive):
    """Universal container box directive across LaTeX/PDF, HTML, and Confluence.

    Emits a docutils ``nodes.container`` with ``doxtr-stylebox`` plus the named
    style class and ``doxtr_stylebox_title`` / ``doxtr_stylebox_notitle`` /
    ``doxtr_stylebox_tone`` attributes.
    """

    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = True
    option_spec = {
        "name": directives.unchanged,
        "title": directives.unchanged,
        "notitle": directives.flag,
        "class": directives.class_option,
        "tone": directives.unchanged,
    }
    has_content = True

    def run(self) -> list[nodes.Node]:
        self.assert_has_content()
        container = nodes.container()
        container["classes"].append("doxtr-stylebox")
        if self.arguments:
            container["classes"].extend(self.arguments[0].split())
        container["classes"].extend(self.options.get("class", []))
        if "notitle" in self.options:
            container["doxtr_stylebox_notitle"] = True
        else:
            raw_title = self.options.get("title")
            if raw_title:
                container["doxtr_stylebox_title"] = raw_title
        if "tone" in self.options and self.options["tone"]:
            container["doxtr_stylebox_tone"] = str(self.options["tone"]).strip().lower()
        self.add_name(container)
        self.state.nested_parse(self.content, self.content_offset, container)
        return [container]


class StyleBoxHtmlPostTransform(SphinxPostTransform):
    """Decorate ``doxtr-stylebox`` containers with title/body markup for HTML/EPUB."""

    default_priority = 450
    builders = ("html", "dirhtml", "singlehtml", "readthedocs", "epub", "epub3")

    def run(self, **kwargs: Any) -> None:
        for node in list(self.document.findall(nodes.container)):
            classes = node.get("classes", [])
            if "doxtr-stylebox" not in classes:
                continue
            tone = node.get("doxtr_stylebox_tone")
            if tone:
                tone_cls = f"doxtr-tone-{tone}"
                if tone_cls not in classes:
                    classes.append(tone_cls)
            if node.get("_doxtr_stylebox_decorated"):
                continue
            node["_doxtr_stylebox_decorated"] = True
            body = nodes.container(classes=["doxtr-stylebox-body"])
            for child in list(node.children):
                body += child
            del node[:]
            title = node.get("doxtr_stylebox_title")
            if title and not node.get("doxtr_stylebox_notitle"):
                title_box = nodes.container(classes=["doxtr-stylebox-title"])
                title_box += nodes.Text(str(title))
                node += title_box
            node += body


class StyleBoxConfluencePostTransform(SphinxPostTransform):
    """Convert ``doxtr-stylebox`` containers to ``confluence_panel`` for Confluence."""

    default_priority = 450
    builders = ("confluence", "singleconfluence")

    def run(self, **kwargs: Any) -> None:
        try:
            from sphinxcontrib.confluencebuilder.nodes import confluence_panel
        except ImportError:
            return
        for node in reversed(list(self.document.findall(nodes.container))):
            classes = node.get("classes", [])
            if "doxtr-stylebox" not in classes:
                continue
            panel = confluence_panel("", ids=list(node.get("ids", [])))
            title = node.get("doxtr_stylebox_title")
            if title and not node.get("doxtr_stylebox_notitle"):
                panel.params["title"] = str(title)
            for child in list(node.children):
                panel += child
            node.replace_self(panel)
