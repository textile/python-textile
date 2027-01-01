from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

_STANDALONE_AMP_RE = re.compile(r'&(?!#?[xX]?(?:[0-9a-fA-F]+|\w{1,8});)')
_RAW_INLINE_CLOSE_RE = re.compile(
    r'</(?:a|abbr|acronym|b|bdi|bdo|big|cite|code|data|del|dfn|em|i|ins|kbd|mark|'
    r'q|rp|rt|ruby|s|samp|small|span|strong|sub|sup|time|tt|u|var)>$',
    flags=re.IGNORECASE,
)


def is_raw_inline_close_html(html: str) -> bool:
    """Return True if *html* ends with a closing inline HTML tag."""
    return bool(_RAW_INLINE_CLOSE_RE.search(html))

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


def escape_text(text: str) -> str:
    """Escape HTML special characters in text content."""
    return (
        text.replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
    )


def escape_text_preserve_entities(text: str) -> str:
    """Escape ``<``, ``>``, and standalone ``&``, preserving valid HTML entities."""
    return (
        _STANDALONE_AMP_RE.sub('&amp;', text)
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
class Fragment:
    """Unwrapped sequence of inline or block AST nodes rendered consecutively."""

    children: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class Document:
    """Root AST node containing top-level blocks and optional inter-block separators."""

    children: list[Node] = field(default_factory=list)
    separators: list[str] | None = None


Node = Document | Fragment | Element | TextNode | RawHTMLNode

_LIST_CONTAINER_TAGS: frozenset[str] = frozenset({'ul', 'ol', 'dl'})
_LIST_ITEM_TAGS: frozenset[str] = frozenset({'li', 'dt', 'dd'})
_TABLE_SECTION_TAGS: frozenset[str] = frozenset({'thead', 'tbody', 'tfoot'})


class HTMLRenderer:
    """Render Textile AST nodes into HTML5 or XHTML strings."""

    def __init__(
        self,
        html_type: HTMLType = 'xhtml',
        *,
        indent: str = '\t',
        sort_attributes: bool = False,
        self_closing_voids: bool | None = None,
    ) -> None:
        if html_type not in ('xhtml', 'html5'):
            raise ValueError(f'Unsupported html_type: {html_type!r}')
        self.html_type = html_type
        self.indent = indent
        self.sort_attributes = sort_attributes
        self.self_closing_voids = (
            (html_type == 'xhtml') if self_closing_voids is None else self_closing_voids
        )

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
            case Document(children=children, separators=separators):
                rendered_blocks = [self.render(child, depth=0) for child in children]
                if separators and len(separators) == len(rendered_blocks) - 1:
                    parts: list[str] = []
                    for idx, block_html in enumerate(rendered_blocks):
                        parts.append(block_html)
                        if idx < len(separators):
                            parts.append(separators[idx])
                    return ''.join(parts)
                return '\n\n'.join(rendered_blocks)

            case Fragment(children=children):
                return ''.join(self.render(child, depth=depth) for child in children)

            case TextNode(text=text):
                return escape_text(text)

            case RawHTMLNode(html=raw_html):
                return raw_html

            case Element(tag=tag, attributes=attributes, children=children):
                attr_str = self.format_attributes(attributes)
                if tag in VOID_ELEMENTS and not children:
                    closing = ' />' if self.self_closing_voids else '>'
                    return f'<{tag}{attr_str}{closing}'

                if self.indent:
                    formatted = self._render_formatted_block(tag, attr_str, children, depth=depth)
                    if formatted is not None:
                        return formatted

                inner = ''.join(self.render(child, depth=depth + 1) for child in children)
                return f'<{tag}{attr_str}>{inner}</{tag}>'

            case _:
                raise TypeError(f'Unsupported AST node: {type(node).__name__}')

    def _render_formatted_block(
        self,
        tag: str,
        attr_str: str,
        children: list[Node],
        *,
        depth: int,
    ) -> str | None:
        base_indent = self.indent * depth

        if tag == 'blockquote':
            lines = [f'<{tag}{attr_str}>']
            child_indent = self.indent * (depth + 1)
            for child in children:
                lines.append(f'{child_indent}{self.render(child, depth=depth + 1)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag in _LIST_CONTAINER_TAGS:
            lines = [f'<{tag}{attr_str}>']
            item_indent = self.indent * (depth + 1)
            for child in children:
                lines.append(f'{item_indent}{self.render(child, depth=depth + 1)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag in _LIST_ITEM_TAGS:
            parts: list[str] = []
            for child in children:
                if isinstance(child, Element) and child.tag in _LIST_CONTAINER_TAGS:
                    parts.append(f'\n{base_indent}{self.render(child, depth=depth)}')
                else:
                    parts.append(self.render(child, depth=depth + 1))
            return f'<{tag}{attr_str}>{"".join(parts)}</{tag}>'

        if tag == 'table':
            lines = [f'<{tag}{attr_str}>']
            section_indent = self.indent * (depth + 1)
            row_indent = self.indent * (depth + 2)
            for child in children:
                if isinstance(child, Element) and child.tag in ('caption', 'colgroup', *_TABLE_SECTION_TAGS):
                    lines.append(f'{section_indent}{self.render(child, depth=depth + 1)}')
                elif isinstance(child, Element) and child.tag == 'tr':
                    lines.append(f'{row_indent}{self.render(child, depth=depth + 2)}')
                else:
                    lines.append(f'{section_indent}{self.render(child, depth=depth + 1)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag == 'colgroup':
            lines = [f'<{tag}{attr_str}>']
            for child in children:
                lines.append(f'{base_indent}{self.render(child, depth=depth)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag in _TABLE_SECTION_TAGS:
            lines = [f'<{tag}{attr_str}>']
            row_indent = self.indent * (depth + 1)
            for child in children:
                lines.append(f'{row_indent}{self.render(child, depth=depth + 1)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag == 'tr':
            lines = [f'<{tag}{attr_str}>']
            cell_indent = self.indent * (depth + 1)
            for child in children:
                lines.append(f'{cell_indent}{self.render(child, depth=depth + 1)}')
            lines.append(f'{base_indent}</{tag}>')
            return '\n'.join(lines)

        if tag in ('td', 'th'):
            parts = []
            for child in children:
                if isinstance(child, Element) and child.tag in _LIST_CONTAINER_TAGS:
                    parts.append(self.render(child, depth=0))
                else:
                    parts.append(self.render(child, depth=depth + 1))
            return f'<{tag}{attr_str}>{"".join(parts)}</{tag}>'

        return None


def format_ast(node: Node, *, indent: str = '  ') -> str:
    """Return a human-readable, indented tree representation of an AST *node*."""
    lines: list[str] = []

    def _visit(current: Node, level: int) -> None:
        pad = indent * level
        match current:
            case Document(children=children, separators=separators):
                sep_info = f', separators={separators!r}' if separators else ''
                lines.append(f'{pad}Document(blocks={len(children)}{sep_info})')
                for child in children:
                    _visit(child, level + 1)

            case Fragment(children=children):
                lines.append(f'{pad}Fragment')
                for child in children:
                    _visit(child, level + 1)

            case Element(tag=tag, attributes=attributes, children=children):
                attr_str = f' {attributes}' if attributes else ''
                lines.append(f'{pad}Element<{tag}>{attr_str}')
                for child in children:
                    _visit(child, level + 1)

            case TextNode(text=text):
                lines.append(f'{pad}Text({text!r})')

            case RawHTMLNode(html=raw_html):
                lines.append(f'{pad}RawHTML({raw_html!r})')

            case _:
                raise TypeError(f'Unsupported AST node: {type(current).__name__}')

    _visit(node, 0)
    return '\n'.join(lines)
