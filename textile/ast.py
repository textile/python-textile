from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

_STANDALONE_AMP_RE = re.compile(r'&(?!#?[xX]?(?:[0-9a-fA-F]+|\w{1,8});)')

HTMLType = Literal['xhtml', 'html5']

VOID_ELEMENTS: frozenset[str] = frozenset({
    'area',
    'base',
    'br',
    'col',
    'embed',
    'hr',
    'img',
    'input',
    'link',
    'meta',
    'param',
    'source',
    'track',
    'wbr',
})

BLOCK_ELEMENTS: frozenset[str] = frozenset({
    'address',
    'article',
    'aside',
    'blockquote',
    'dd',
    'div',
    'dl',
    'dt',
    'fieldset',
    'figcaption',
    'figure',
    'footer',
    'form',
    'h1',
    'h2',
    'h3',
    'h4',
    'h5',
    'h6',
    'header',
    'hr',
    'li',
    'main',
    'nav',
    'ol',
    'p',
    'pre',
    'section',
    'table',
    'tbody',
    'td',
    'tfoot',
    'th',
    'thead',
    'tr',
    'ul',
})


def escape_text(text: str) -> str:
    """Escape HTML special characters in text content."""
    return (
        text.replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
    )


def escape_attribute(value: str) -> str:
    """Escape HTML special characters in an attribute value.

    Always escapes ``<``, ``>``, ``"``, and ``'`` to prevent attribute breakout,
    while preserving already-encoded HTML character entities such as ``&#8217;``.
    """
    return (
        _STANDALONE_AMP_RE.sub('&amp;', value)
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace("'", '&#39;')
        .replace('"', '&quot;')
    )


@dataclass(slots=True)
class TextNode:
    """Plain text node whose content is HTML-escaped on render."""

    text: str


@dataclass(slots=True)
class RawHTMLNode:
    """Raw/pre-escaped HTML node emitted verbatim during rendering."""

    html: str


@dataclass(slots=True)
class Element:
    """Structured HTML element node with attributes and child nodes."""

    tag: str
    attributes: dict[str, str] = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class Document:
    """Root AST node containing top-level blocks and nodes."""

    children: list[Node] = field(default_factory=list)


Node = Document | Element | TextNode | RawHTMLNode


class HTMLRenderer:
    """Render Textile AST nodes into HTML5 or XHTML strings."""

    def __init__(
        self,
        html_type: HTMLType = 'xhtml',
        *,
        indent: str = '\t',
        sort_attributes: bool = False,
    ) -> None:
        if html_type not in ('xhtml', 'html5'):
            raise ValueError(f'Unsupported html_type: {html_type!r}')
        self.html_type = html_type
        self.indent = indent
        self.sort_attributes = sort_attributes

    def format_attributes(self, attributes: dict[str, str]) -> str:
        """Serialize an attribute mapping into a safely escaped HTML attribute string."""
        if not attributes:
            return ''
        items = sorted(attributes.items()) if self.sort_attributes else attributes.items()
        parts = [f'{key}="{escape_attribute(str(value))}"' for key, value in items]
        return ' ' + ' '.join(parts)

    def render(self, node: Node, *, depth: int = 0) -> str:
        """Render an AST node (and its subtree) into HTML."""
        match node:
            case Document(children=children):
                rendered_blocks: list[str] = []
                for child in children:
                    prefix = self.indent if self._should_indent_top_level(child) else ''
                    rendered_blocks.append(f'{prefix}{self.render(child, depth=0)}')
                return '\n\n'.join(rendered_blocks)

            case TextNode(text=text):
                return escape_text(text)

            case RawHTMLNode(html=raw_html):
                return raw_html

            case Element(tag=tag, attributes=attributes, children=children):
                attr_str = self.format_attributes(attributes)
                if tag in VOID_ELEMENTS and not children:
                    closing = ' />' if self.html_type == 'xhtml' else '>'
                    return f'<{tag}{attr_str}{closing}'

                inner = ''.join(self.render(child, depth=depth + 1) for child in children)
                return f'<{tag}{attr_str}>{inner}</{tag}>'

            case _:
                raise TypeError(f'Unsupported AST node: {type(node).__name__}')

    def _should_indent_top_level(self, node: Node) -> bool:
        """Return whether a top-level document child should receive block indentation."""
        return (
            bool(self.indent)
            and isinstance(node, Element)
            and node.tag in BLOCK_ELEMENTS
            and node.tag != 'pre'
        )
